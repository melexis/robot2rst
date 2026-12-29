import os
import re
from collections import namedtuple

from robot.api import get_model, Token
from robot.parsing import ModelVisitor


class ParserApplication(ModelVisitor):
    """ Class used to extract all useful info from the .robot file.

    See https://robot-framework.readthedocs.io/en/v6.0.2/autodoc/robot.api.html#inspecting-model

    Attributes:
        tests (list): List of objects with attributes name (str), doc (str) and tags (list).
        variables (dict): Dictionary mapping variables, e.g. '${MESSAGE}', to their values
        title (str): Optional document heading from the suite's Title metadata.
    """
    TestAttributes = namedtuple('TestAttributes', 'name doc tags')

    def __init__(self, robot_file, tags_for_inclusion, *args, **kwargs):
        """ Constructor

        Args:
            robot_file (Path): Path to the .robot file.
            tags_for_inclusion (list): Regexes for matching tags. A test case is included if every regex matches at
                least one of its tags.
        """
        super().__init__(*args, **kwargs)
        self.robot_file = str(robot_file.resolve(strict=True))
        self.model = get_model(self.robot_file)
        self.tests = []
        self.variables = {}
        self.title = ''
        self.tags_for_inclusion = tags_for_inclusion

    def run(self):
        """Runs the parser on the parsed Robot Framework model."""
        self.visit(self.model)
        title = self.replace_variables(self.replace_env_variables(self.title))
        self.title = ' '.join(title.split())

    @staticmethod
    def replace_env_variables(text):
        """Replaces references to environment variables, e.g. '%{HOME}', by their values.

        Args:
            text (str): Text that may contain references to environment variables.

        Returns:
            str: Text in which references to existing environment variables have been replaced.
        """
        for var_name in re.findall(r'%\{(.+?)\}', text):
            if var_name in os.environ:
                text = text.replace(f'%{{{var_name}}}', os.environ[var_name])
        return text

    def replace_variables(self, text):
        """Replaces references to variables from the 'Variables' section by their values.

        Args:
            text (str): Text that may contain references to variables.

        Returns:
            str: Text in which references to known variables have been replaced.
        """
        for variable, value in self.variables.items():
            text = text.replace(variable, value)
        return text

    def visit_Metadata(self, node):
        """Keep the suite title on a single line for the RST heading."""
        if (node.get_value(Token.NAME) or '').casefold() == 'title':
            self.title = ' '.join(node.get_values(Token.ARGUMENT)).strip()

    def visit_VariableSection(self, node):
        """Visitor method for 'Variable' sections. Extracts scalar variables and their values."""
        for element in node.body:
            element_type = getattr(element, 'type', None)
            if element_type == Token.VARIABLE:
                name = element.get_value(Token.VARIABLE)
                value = ' '.join(element.get_values(Token.ARGUMENT))
                match = re.fullmatch(r"\${(.+)}", value)
                if match:
                    value = match.group(1)
                self.variables[name] = value

    def visit_TestCase(self, node):
        """Visitor method for 'TestCase' nodes.

        Extracts the test case name, documentation, and tags. It also performs environment variable substitution in
        the documentation and evaluates if the test case should be included based on its tags.
        """
        doc = ''
        tags = []
        for element in node.body:
            element_type = getattr(element, 'type', None)
            if element_type == Token.DOCUMENTATION:
                in_docstring = False
                previous_token = None
                for token in element.tokens:
                    if in_docstring and token.type in (Token.ARGUMENT, Token.EOL, Token.SEPARATOR):
                        if previous_token is None or previous_token.type != Token.CONTINUATION:
                            doc += token.value
                        elif len(token.value) > 2:
                            doc += token.value[2:]  # remove two leading spaces, which are needed to separate the text
                    elif token.type == Token.CONTINUATION:
                        doc = doc.rstrip(' ')
                    elif token.type == Token.DOCUMENTATION:
                        in_docstring = True
                    previous_token = token
            elif element_type == Token.TAGS:
                tags = [el.value for el in element.tokens if el.type == Token.ARGUMENT]

        doc = self.replace_env_variables(doc)

        if self.evaluate_inclusion(tags):
            self.tests.append(self.TestAttributes(node.name, doc, tags))

    def evaluate_inclusion(self, tags):
        """Evaluates if a test case should be included based on its tags.

        A test case is included if every regex in `self.tags_for_inclusion` matches at least one of its tags.

        Args:
            tags (list[str]): A list of tags from the test case.

        Returns:
            bool: True if the test case should be included, False otherwise.
        """
        for pattern in self.tags_for_inclusion:
            regexp = re.compile(pattern)
            for tag in tags:
                if regexp.match(tag):
                    break
            else:
                return False
        return True
